/* High-DPI Canvas chart & drawing engine (1:1 Web port of SpikeDesktop DesktopCandleCanvas).
 * Unifies candles, SPIKE Cloud V1.9, Month First-Week 1.618 V1.5, Monday 1.618, 4H Trendlines,
 * Dual MA V1.1, Order Signal V3.0, paper/backtest trade overlays, draggable price alerts,
 * full 13-tool drawing suite with OHLC magnet, and Bar Replay cut preview in ONE single chart. */
(() => {
  'use strict';

  const RIGHT_AXIS_W = 74;
  const BOTTOM_AXIS_H = 26;
  const MIN_SPACING = 1.2;
  const MAX_SPACING = 46;
  const DEFAULT_RIGHT_PAD = 10;
  const UI_FONT = '-apple-system, BlinkMacSystemFont, "SF Pro Text", "PingFang SC", sans-serif';

  const themesMod = typeof window !== 'undefined' ? window.SpikeTerminalThemes : null;
  const indMod = typeof window !== 'undefined' ? window.SpikeTerminalIndicators : null;
  const hexAlpha = themesMod?.hexAlpha || ((h) => h);

  // ---- Price & Time Formatting ----

  function formatPrice(val) {
    if (!Number.isFinite(val)) return '—';
    const abs = Math.abs(val);
    let d = 2;
    if (abs === 0) return '0';
    if (abs >= 10000) d = 1;
    else if (abs >= 100) d = 2;
    else if (abs >= 10) d = 3;
    else if (abs >= 1) d = 4;
    else if (abs >= 0.01) d = 5;
    else if (abs >= 0.0001) d = 6;
    else d = 8;
    return val.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
  }

  function formatCompactVol(v) {
    if (!Number.isFinite(v) || v <= 0) return '0';
    if (v >= 1e9) return (v / 1e9).toFixed(2) + 'B';
    if (v >= 1e6) return (v / 1e6).toFixed(2) + 'M';
    if (v >= 1e3) return (v / 1e3).toFixed(1) + 'K';
    return v.toFixed(0);
  }

  const bjAxisDate = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', month: '2-digit', day: '2-digit' });
  const bjAxisTime = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
  const bjCrosshair = new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  });

  function formatCountdown(periodSec) {
    if (!periodSec || periodSec <= 0) return '';
    const nowSec = Math.floor(Date.now() / 1000);
    const rem = Math.max(0, (Math.floor(nowSec / periodSec) + 1) * periodSec - nowSec);
    const d = Math.floor(rem / 86400);
    const h = Math.floor((rem % 86400) / 3600);
    const m = Math.floor((rem % 3600) / 60);
    const s = rem % 60;
    const p = n => String(n).padStart(2, '0');
    if (d > 0) return `${d}d ${p(h)}:${p(m)}`;
    if (h > 0) return `${p(h)}:${p(m)}:${p(s)}`;
    return `${p(m)}:${p(s)}`;
  }

  // ---- Geometry & Liang-Barsky Line Clipper ----

  function candleGeometry(spacing, dpr = 2) {
    const s = Math.max(1, dpr);
    const spacingPx = spacing * s;
    let bodyPx;
    if (spacingPx <= 2.5) bodyPx = Math.max(1, Math.floor(spacingPx));
    else if (spacingPx <= 5.5) bodyPx = Math.max(1, Math.floor(spacingPx) - 1);
    else {
      const raw = Math.floor(spacingPx * 0.80);
      const gap = Math.max(2, spacingPx - raw);
      bodyPx = Math.max(2, Math.floor(spacingPx - gap));
    }
    const wickPx = spacingPx >= 7 ? Math.max(1, Math.round(s)) : 1;
    let alignedBody = bodyPx;
    if (alignedBody >= 3 && (Math.round(alignedBody) % 2) !== (Math.round(wickPx) % 2)) {
      alignedBody = alignedBody + 1 <= spacingPx - 1 ? alignedBody + 1 : Math.max(1, alignedBody - 1);
    }
    return { bodyW: alignedBody / s, wickW: wickPx / s };
  }

  function clipSegment(x1, y1, x2, y2, rx, ry, rw, rh) {
    if (![x1, y1, x2, y2].every(Number.isFinite)) return null;
    const dx = x2 - x1, dy = y2 - y1;
    let t0 = 0, t1 = 1;
    const clip = (p, q) => {
      if (Math.abs(p) < 1e-12) return q >= 0;
      const r = q / p;
      if (p < 0) { if (r > t1) return false; if (r > t0) t0 = r; }
      else { if (r < t0) return false; if (r < t1) t1 = r; }
      return true;
    };
    if (!clip(-dx, x1 - rx) || !clip(dx, rx + rw - x1) || !clip(-dy, y1 - ry) || !clip(dy, ry + rh - y1)) return null;
    return [x1 + t0 * dx, y1 + t0 * dy, x1 + t1 * dx, y1 + t1 * dy];
  }

  function clipRay(ox, oy, tx, ty, rx, ry, rw, rh) {
    const dx = tx - ox, dy = ty - oy;
    const len = Math.hypot(dx, dy);
    if (len < 1e-6) return null;
    const reach = Math.max(rw, rh) * 10 + Math.max(Math.abs(ox - rx), Math.abs(oy - ry)) * 2;
    return clipSegment(ox, oy, ox + (dx / len) * reach, oy + (dy / len) * reach, rx, ry, rw, rh);
  }

  function niceTicks(low, high, target = 8, isLog = false) {
    if (!Number.isFinite(low) || !Number.isFinite(high) || high <= low) return [];
    const span = high - low;
    const rawStep = span / Math.max(2, target);
    const pow = Math.pow(10, Math.floor(Math.log10(rawStep)));
    const norm = rawStep / pow;
    const step = (norm <= 1.2 ? 1 : norm <= 2.2 ? 2 : norm <= 3.5 ? 2.5 : norm <= 6.5 ? 5 : 10) * pow;
    const first = Math.ceil(low / step) * step;
    const out = [];
    for (let v = first, k = 0; v <= high + step * 1e-6 && k < 32; v += step, k++) {
      if (isLog && v <= 0) continue;
      out.push(v);
    }
    return out;
  }

  function distToSegment(px, py, x1, y1, x2, y2) {
    const dx = x2 - x1, dy = y2 - y1;
    const len2 = dx * dx + dy * dy;
    if (len2 < 1e-6) return Math.hypot(px - x1, py - y1);
    let t = ((px - x1) * dx + (py - y1) * dy) / len2;
    t = Math.max(0, Math.min(1, t));
    return Math.hypot(px - (x1 + t * dx), py - (y1 + t * dy));
  }

  // ---- Main Chart Controller Class ----

  class SpikeTerminalCanvas {
    constructor(container, callbacks = {}) {
      this.container = container;
      this.cb = callbacks;
      this.canvas = document.createElement('canvas');
      this.canvas.className = 'st-candle-canvas';
      this.canvas.style.cssText = 'display:block;width:100%;height:100%;touch-action:none;user-select:none;-webkit-user-select:none;-webkit-touch-callout:none;-webkit-user-drag:none;';
      container.innerHTML = '';
      container.appendChild(this.canvas);
      this.ctx = this.canvas.getContext('2d');

      this.width = 800;
      this.height = 500;
      this.dpr = Math.min(window.devicePixelRatio || 1, 3);

      // View state
      this.spacing = 10;
      this.rightOffsetBars = DEFAULT_RIGHT_PAD;
      this.autoScale = true;
      this.isLogScale = false;
      this.manualDomain = null; // { low, high }
      this.hasInitializedFit = false;
      this.lastSymbolKey = '';

      // Data snapshot (pushed from store)
      this.state = {
        symbol: 'BTC-USDT-SWAP',
        period: '1H',
        candles: [],
        indicators: { averages: [], cloudSegments: [] },
        cloudV19: { weeks: [], plans: [], markers: [], keyCandleWindows: [], trendlines: [] },
        orderSignalV3: null,
        mondayLevels: null,
        historicalMondays: [],
        monthRanges: [],
        activeTrendline: null,
        isTrendlineFocusMode: false,
        eventMarkers: [],
        paperTrades: [],
        priceAlerts: [],
        replayPayload: null,
        drawings: [],
        overlayConfig: themesMod?.DEFAULT_OVERLAY_CONFIG || {},
        indicatorSettings: themesMod?.DEFAULT_INDICATOR_SETTINGS || {},
        candleStyle: themesMod?.DEFAULT_CANDLE_STYLE || {},
        fibSettings: themesMod?.DEFAULT_FIB_SETTINGS || {},
        palette: themesMod?.resolvePalette('tvClassic', 'tvBlue'),
        activeTool: 'select',
        magnetMode: 'weak', // off | weak | strong
        drawingsLocked: false,
        isBarReplayActive: false,
        isReplayPicking: false,
        replayCutoffTime: null,
        isLoading: false,
      };

      // Interaction state
      this.hover = null; // { x, y }
      this.selectedDrawingId = null;
      this.draftDrawing = null; // { type, points: [] }
      this.drag = null;
      this.glide = null;
      this.draggingAlert = null; // { id, previewPrice }
      this.touchPoints = new Map();
      this.pinchStart = null;
      this.longPressTimer = null;
      this.touchCrosshairActive = false;
      this.lastHistoryTriggerMs = 0;
      this.rafId = null;
      this.dirty = true;
      this.mapper = null;
      this.destroyed = false;

      this._bindEvents();
      this._observeResize();
      this._countdownTimer = setInterval(() => {
        if (!this.destroyed && !document.hidden) this.scheduleRender();
      }, 1000);
    }

    setState(patch) {
      const prevSym = this.state.symbol;
      const prevPer = this.state.period;
      const prevReplay = this.state.replayPayload;
      Object.assign(this.state, patch);
      const symKey = `${this.state.symbol}|${this.state.period}|${this.state.replayPayload ? 'rp' : 'live'}`;
      if (symKey !== this.lastSymbolKey) {
        this.lastSymbolKey = symKey;
        this.hasInitializedFit = false;
        this.autoScale = true;
        this.manualDomain = null;
        this.glide = null;
        this.draftDrawing = null;
        if (prevSym !== this.state.symbol) this.selectedDrawingId = null;
      }
      if (!this.hasInitializedFit && this.state.candles.length > 0) {
        this.fitInitial(prevReplay !== this.state.replayPayload);
      }
      this.scheduleRender();
    }

    fitInitial(isReplay = false) {
      const bars = this.state.candles;
      if (!bars.length) return;
      const plotW = Math.max(120, this.width - RIGHT_AXIS_W);
      if (isReplay && this.state.replayPayload) {
        const count = Math.min(bars.length, 140);
        this.spacing = Math.max(MIN_SPACING, Math.min(18, plotW / Math.max(40, count)));
        this.rightOffsetBars = 14;
      } else {
        const targetBars = this.width < 640 ? 68 : 115;
        this.spacing = Math.max(MIN_SPACING, Math.min(20, plotW / targetBars));
        this.rightOffsetBars = this.width < 640 ? 7 : DEFAULT_RIGHT_PAD;
      }
      this.autoScale = true;
      this.manualDomain = null;
      this.hasInitializedFit = true;
    }

    scrollToLatest() {
      const target = this.width < 640 ? 7 : DEFAULT_RIGHT_PAD;
      this._startEase(target);
      this.autoScale = true;
      this.manualDomain = null;
      this.scheduleRender();
    }

    fitAll() {
      const bars = this.state.candles;
      if (!bars.length) return;
      const plotW = Math.max(120, this.width - RIGHT_AXIS_W);
      this.spacing = Math.max(MIN_SPACING, Math.min(24, plotW / (bars.length + 12)));
      this.rightOffsetBars = 8;
      this.autoScale = true;
      this.manualDomain = null;
      this.scheduleRender();
    }

    zoomRangeDays(days) {
      const bars = this.state.candles;
      if (!bars.length) return;
      const step = indMod?.PERIOD_SECONDS?.[this.state.period] || 3600;
      const plotW = Math.max(120, this.width - RIGHT_AXIS_W);
      if (days <= 0) { this.fitAll(); return; }
      const targetBars = Math.max(24, Math.min(bars.length + 10, (days * 86400) / step));
      this.spacing = Math.max(MIN_SPACING, Math.min(MAX_SPACING, plotW / targetBars));
      this.rightOffsetBars = 8;
      this.autoScale = true;
      this.manualDomain = null;
      this.scheduleRender();
    }

    focusTimestamp(epochSec, immediate = false) {
      const bars = this.state.candles;
      if (!bars.length || !Number.isFinite(epochSec)) return;
      const step = indMod?.PERIOD_SECONDS?.[this.state.period] || 3600;
      const lastTime = bars[bars.length - 1].time;
      const barsAgo = (lastTime - epochSec) / step;
      const plotW = Math.max(120, this.width - RIGHT_AXIS_W);
      const visBars = plotW / Math.max(1, this.spacing);
      const targetOffset = this._clampOffset(visBars * 0.42 - barsAgo);
      if (immediate) {
        this.glide = null;
        this.rightOffsetBars = targetOffset;
      } else {
        this._startEase(targetOffset);
      }
      this.autoScale = true;
      this.manualDomain = null;
      this.scheduleRender();
    }

    toggleLogScale() {
      this.isLogScale = !this.isLogScale;
      this.autoScale = true;
      this.manualDomain = null;
      this.scheduleRender();
      return this.isLogScale;
    }

    setAutoScale(on = true) {
      this.autoScale = on;
      if (on) this.manualDomain = null;
      this.scheduleRender();
    }

    getSelectedDrawing() {
      return (this.state.drawings || []).find(d => d.id === this.selectedDrawingId) || null;
    }

    selectDrawing(id) {
      this.selectedDrawingId = id;
      this.cb.onSelectDrawing?.(id);
      this.scheduleRender();
    }

    _clampOffset(val) {
      const bars = this.state.candles;
      const plotW = Math.max(60, this.width - RIGHT_AXIS_W);
      const visBars = Math.max(1, plotW / Math.max(1, this.spacing));
      const lower = -Math.max(0, bars.length - visBars * 0.18);
      const upper = visBars * 0.78;
      return Math.min(Math.max(val, lower), upper);
    }

    _startEase(targetOffset, duration = 260) {
      this.glide = {
        kind: 'ease', start: performance.now(), from: this.rightOffsetBars, to: targetOffset, duration,
      };
      this.scheduleRender();
    }

    _startInertia(vxPxPerSec) {
      if (!Number.isFinite(vxPxPerSec) || Math.abs(vxPxPerSec) < 180) return;
      const vBars = -(vxPxPerSec * 0.68) / Math.max(1, this.spacing);
      this.glide = {
        kind: 'inertia', start: performance.now(), from: this.rightOffsetBars, v: vBars, decay: 5.4,
      };
      this.scheduleRender();
    }

    resize() {
      const rect = this.container.getBoundingClientRect();
      if (rect.width < 10 || rect.height < 10) return;
      this.width = rect.width;
      this.height = rect.height;
      this.dpr = Math.min(window.devicePixelRatio || 1, 3);
      this.canvas.width = Math.round(this.width * this.dpr);
      this.canvas.height = Math.round(this.height * this.dpr);
      if (!this.hasInitializedFit && this.state.candles.length > 0) this.fitInitial();
      this.scheduleRender();
    }

    _observeResize() {
      this._ro = new ResizeObserver(() => this.resize());
      this._ro.observe(this.container);
      this.resize();
    }

    scheduleRender() {
      this.dirty = true;
      if (this.rafId || this.destroyed) return;
      this.rafId = requestAnimationFrame(() => {
        this.rafId = null;
        if (this.destroyed) return;
        this._stepGlide();
        if (this.dirty) {
          this.dirty = false;
          this.render();
        }
        if (this.glide) this.scheduleRender();
      });
    }

    _stepGlide() {
      if (!this.glide) return;
      const dt = (performance.now() - this.glide.start) / 1000;
      if (this.glide.kind === 'ease') {
        const p = Math.min(1, dt / (this.glide.duration / 1000));
        const ease = 1 - Math.pow(1 - p, 4);
        this.rightOffsetBars = this._clampOffset(this.glide.from + (this.glide.to - this.glide.from) * ease);
        this.dirty = true;
        if (p >= 1) this.glide = null;
      } else {
        const { from, v, decay } = this.glide;
        const next = this._clampOffset(from + (v / decay) * (1 - Math.exp(-decay * dt)));
        const speedNow = Math.abs(v * Math.exp(-decay * dt)) * this.spacing;
        this.rightOffsetBars = next;
        this.dirty = true;
        if (speedNow < 14 || dt > 0.65) this.glide = null;
      }
      this._maybeTriggerHistoryLoad();
    }

    _maybeTriggerHistoryLoad() {
      const bars = this.state.candles;
      if (!bars.length || this.state.isLoading || this.state.replayPayload) return;
      const now = Date.now();
      if (now - this.lastHistoryTriggerMs < 900) return;
      const plotW = Math.max(60, this.width - RIGHT_AXIS_W);
      const visBars = plotW / Math.max(1, this.spacing);
      const leftVisiblePos = (bars.length + this.rightOffsetBars) - visBars;
      if (leftVisiblePos <= 60) {
        this.lastHistoryTriggerMs = now;
        this.cb.onLoadMoreHistory?.();
      }
    }

    // ---- Coordinate Mapper ----

    _buildMapper() {
      const bars = this.state.candles;
      const step = indMod?.PERIOD_SECONDS?.[this.state.period] || 3600;
      const plotW = Math.max(60, this.width - RIGHT_AXIS_W);
      const plotH = Math.max(60, this.height - BOTTOM_AXIS_H);
      const spacing = this.spacing;
      const lastTime = bars.length ? bars[bars.length - 1].time : Math.floor(Date.now() / 1000);
      const rightEdgeIdx = (bars.length - 1) + this.rightOffsetBars;

      const xForIndex = (idx) => plotW - (rightEdgeIdx - idx) * spacing;
      const indexAtX = (x) => rightEdgeIdx - (plotW - x) / spacing;
      const xAtTime = (t) => {
        if (!bars.length) return plotW * 0.5;
        // Fast uniform-step projection with exact match to existing bars
        const idx = (bars.length - 1) + (t - lastTime) / step;
        return xForIndex(idx);
      };
      const timeAtX = (x) => lastTime + (indexAtX(x) - (bars.length - 1)) * step;

      // Visible bar range for auto-scale
      let startIdx = Math.max(0, Math.floor(indexAtX(0)) - 2);
      let endIdx = Math.min(bars.length - 1, Math.ceil(indexAtX(plotW)) + 2);
      if (endIdx < startIdx) { startIdx = 0; endIdx = bars.length - 1; }

      let pLow = Infinity, pHigh = -Infinity;
      if (!this.autoScale && this.manualDomain) {
        pLow = this.manualDomain.low;
        pHigh = this.manualDomain.high;
      } else {
        for (let i = startIdx; i <= endIdx; i++) {
          const b = bars[i];
          if (!b) continue;
          if (b.low < pLow) pLow = b.low;
          if (b.high > pHigh) pHigh = b.high;
        }
        // Include active replay/paper entry-stop-target in view
        if (this.state.replayPayload) {
          for (const k of ['entry', 'stop', 'target', 'exit']) {
            const v = Number(this.state.replayPayload[k]);
            if (Number.isFinite(v) && v > 0) {
              if (v < pLow) pLow = v;
              if (v > pHigh) pHigh = v;
            }
          }
        }
        if (!Number.isFinite(pLow) || !Number.isFinite(pHigh) || pHigh <= pLow) {
          const mid = bars.length ? bars[bars.length - 1].close : 100;
          pLow = mid * 0.98; pHigh = mid * 1.02;
        } else {
          const pad = (pHigh - pLow) * 0.10;
          pLow = Math.max(this.isLogScale ? pLow * 0.5 : 0, pLow - pad);
          pHigh = pHigh + pad;
        }
      }

      const logLow = this.isLogScale ? Math.log(Math.max(1e-12, pLow)) : pLow;
      const logHigh = this.isLogScale ? Math.log(Math.max(1e-12, pHigh)) : pHigh;
      const span = Math.max(1e-12, logHigh - logLow);

      const yForPrice = (price) => {
        const v = this.isLogScale ? Math.log(Math.max(1e-12, price)) : price;
        return plotH - ((v - logLow) / span) * plotH;
      };
      const priceAtY = (y) => {
        const frac = (plotH - y) / plotH;
        const v = logLow + frac * span;
        return this.isLogScale ? Math.exp(v) : v;
      };

      return {
        plotW, plotH, spacing, step, startIdx, endIdx, pLow, pHigh,
        xForIndex, indexAtX, xAtTime, timeAtX, yForPrice, priceAtY,
      };
    }

    // ---- Rendering Pipeline ----

    render() {
      const ctx = this.ctx;
      const dpr = this.dpr;
      const W = this.width, H = this.height;
      const st = this.state;
      const pal = st.palette;
      if (!ctx || !pal || W < 10 || H < 10) return;

      const m = this._buildMapper();
      this.mapper = m;
      const snap = (v) => Math.round(v * dpr) / dpr;
      const snapHalf = (v) => (Math.floor(v * dpr) + 0.5) / dpr;

      ctx.save();
      ctx.scale(dpr, dpr);

      // 1. Canvas background
      ctx.fillStyle = pal.canvasBg;
      ctx.fillRect(0, 0, W, H);

      const bars = st.candles || [];
      if (!bars.length) {
        ctx.fillStyle = pal.canvasTextMuted;
        ctx.font = '13px -apple-system, BlinkMacSystemFont, "SF Pro Text", sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText(st.isLoading ? `正在载入 ${indMod?.shortSymbol(st.symbol) || st.symbol} · ${st.period} K 线…` : '暂无 K 线数据', m.plotW / 2, m.plotH / 2);
        this._drawAxesFrame(ctx, m, pal, snapHalf);
        ctx.restore();
        return;
      }

      const cfg = st.overlayConfig || {};
      const indSet = st.indicatorSettings || {};
      const cs = indSet.cloudV19 || {};
      const mfSet = indSet.monthFib || {};
      const maSet = indSet.dualMA || {};
      const v19 = st.cloudV19 || { weeks: [], plans: [], markers: [], keyCandleWindows: [], trendlines: [] };

      // ---- Plot Clip Region ----
      ctx.save();
      ctx.beginPath();
      ctx.rect(0, 0, m.plotW, m.plotH);
      ctx.clip();

      // 2. Grid
      const timeTicks = this._computeTimeTicks(m);
      const priceTicks = niceTicks(m.pLow, m.pHigh, Math.max(6, Math.min(14, Math.floor(m.plotH / 46))), this.isLogScale);
      if (cfg.showGrid) {
        ctx.strokeStyle = pal.gridLine;
        ctx.lineWidth = 1;
        ctx.beginPath();
        for (const p of priceTicks) {
          const y = snapHalf(m.yForPrice(p));
          ctx.moveTo(0, y); ctx.lineTo(m.plotW, y);
        }
        for (const tk of timeTicks) {
          const x = snapHalf(tk.x);
          ctx.moveTo(x, 0); ctx.lineTo(x, m.plotH);
        }
        ctx.stroke();
      }

      // 3. Month first week shading (retired by owner)
      const monthRes = { lines: [], zones: [] };
      if (monthRes.zones.length) {
        ctx.fillStyle = hexAlpha(mfSet.boundaryHex || '#6A707E', st.isTrendlineFocusMode ? 0.04 : 0.08);
        for (const z of monthRes.zones) {
          const x1 = Math.max(0, m.xAtTime(z.startTime));
          const x2 = Math.min(m.plotW, m.xAtTime(z.readyTime));
          if (x2 > x1) ctx.fillRect(x1, 0, x2 - x1, m.plotH);
        }
      }

      // 4. SPIKE Cloud V1.9 EMA 20/50 silk translucent fill
      if (cfg.showCloud && st.indicators?.cloudSegments?.length) {
        const bullCol = hexAlpha(cs.cloudBullHex || '#2DB88F', cs.cloudOpacity ?? 0.22);
        const bearCol = hexAlpha(cs.cloudBearHex || '#D2647C', cs.cloudOpacity ?? 0.22);
        for (const seg of st.indicators.cloudSegments) {
          if (seg.points.length < 2) continue;
          ctx.beginPath();
          for (let i = 0; i < seg.points.length; i++) {
            const x = m.xAtTime(seg.points[i].time);
            const y = m.yForPrice(seg.points[i].ema20);
            if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
          }
          for (let i = seg.points.length - 1; i >= 0; i--) {
            ctx.lineTo(m.xAtTime(seg.points[i].time), m.yForPrice(seg.points[i].ema50));
          }
          ctx.closePath();
          ctx.fillStyle = seg.bullish ? bullCol : bearCol;
          ctx.fill();
        }
      }

      // 5. V1.9 Trade Reference Plans (green profit + red stop + R ticks)
      if (cfg.showCloud && cfg.showV19Plans && v19.plans?.length) {
        const visL = m.timeAtX(0), visR = m.timeAtX(m.plotW);
        const splitPre = Boolean(cs.distinguishPreConfirmZone);
        const profitCol = hexAlpha(cs.profitFillHex || '#10B981', cs.planOpacity ?? 0.26);
        const lossCol = hexAlpha(cs.lossFillHex || '#F43F5E', Math.min(0.6, (cs.planOpacity ?? 0.26) + 0.03));
        const preCol = pal.darkCanvas
          ? hexAlpha(cs.profitFillHex || '#10B981', Math.max(0.06, (cs.planOpacity ?? 0.26) * 0.42))
          : 'rgba(6, 78, 59, 0.30)';
        for (const p of v19.plans) {
          const effEnd = splitPre ? p.inclusiveDrawEndTime : p.drawEndTime;
          if (effEnd < visL || p.confirmedTime > visR || effEnd <= p.confirmedTime) continue;
          const x1 = m.xAtTime(p.confirmedTime);
          const x2 = Math.max(x1 + 2, m.xAtTime(effEnd));
          const yEntry = m.yForPrice(p.entry);
          const yStop = m.yForPrice(p.stop);
          ctx.fillStyle = lossCol;
          ctx.fillRect(x1, Math.min(yEntry, yStop), x2 - x1, Math.max(1, Math.abs(yStop - yEntry)));

          const extent = Math.max(p.plannedRR, p.peakR);
          const farPrice = p.entry + p.side * extent * p.risk;
          const yFar = m.yForPrice(farPrice);
          if (splitPre && Number.isFinite(p.confirmClose)) {
            const midP = p.side === 1 ? Math.min(Math.max(p.confirmClose, p.entry), farPrice) : Math.max(Math.min(p.confirmClose, p.entry), farPrice);
            const yMid = m.yForPrice(midP);
            ctx.fillStyle = preCol;
            ctx.fillRect(x1, Math.min(yEntry, yMid), x2 - x1, Math.abs(yMid - yEntry));
            ctx.fillStyle = profitCol;
            ctx.fillRect(x1, Math.min(yMid, yFar), x2 - x1, Math.abs(yFar - yMid));
          } else {
            ctx.fillStyle = profitCol;
            ctx.fillRect(x1, Math.min(yEntry, yFar), x2 - x1, Math.max(1, Math.abs(yFar - yEntry)));
          }

          if (cs.showRLabels && (x2 - x1) >= 16) {
            ctx.font = `600 9.5px ${UI_FONT}`;
            ctx.fillStyle = pal.v19RInk;
            ctx.textAlign = 'right';
            const ticks = [5, 10].filter(r => r < p.peakR - 0.8);
            for (const r of ticks) {
              const yr = m.yForPrice(p.entry + p.side * r * p.risk);
              ctx.fillText(`${r}R`, x2 - 2, yr - 2);
            }
            if (p.peakR >= 1) {
              const yp = m.yForPrice(p.entry + p.side * p.peakR * p.risk);
              ctx.fillText(`${p.peakR.toFixed(1)}R`, x2 - 2, p.side === 1 ? yp - 3 : yp + 10);
            }
          }
        }
      }

      // 6. Volume Histogram
      if (cfg.showVolume) {
        let maxVol = 0;
        for (let i = m.startIdx; i <= m.endIdx; i++) {
          if (bars[i]?.volume > maxVol) maxVol = bars[i].volume;
        }
        if (maxVol > 0) {
          const maxVolH = m.plotH * 0.16;
          const { bodyW } = candleGeometry(m.spacing, dpr);
          for (let i = m.startIdx; i <= m.endIdx; i++) {
            const b = bars[i];
            if (!b || !b.volume) continue;
            const vh = (b.volume / maxVol) * maxVolH;
            const x = m.xForIndex(i);
            ctx.fillStyle = b.close >= b.open ? hexAlpha(pal.candleBull, 0.25) : hexAlpha(pal.candleBear, 0.25);
            ctx.fillRect(snap(x - bodyW / 2), m.plotH - vh, bodyW, vh);
          }
        }
      }

      // 7. Month First Week 1.618 V1.5 & Monday 1.618 Lines (1:1 macOS right-aligned collision-free labels)
      const placedLabelYs = [];
      const muteAlpha = st.isTrendlineFocusMode ? 0.52 : 1.0;
      const drawChartLine = (ln) => {
        const y = snapHalf(m.yForPrice(ln.price));
        if (y < -4 || y > m.plotH + 4) return;
        const x1 = ln.startTime != null ? Math.max(0, m.xAtTime(ln.startTime)) : 0;
        const x2 = ln.endTime != null ? Math.min(m.plotW, m.xAtTime(ln.endTime)) : m.plotW;
        if (x2 <= x1) return;
        ctx.save();
        ctx.globalAlpha = muteAlpha;
        ctx.strokeStyle = ln.color;
        ctx.lineWidth = ln.lineWidth || 1;
        if (ln.dash) ctx.setLineDash(ln.dash);
        ctx.beginPath();
        ctx.moveTo(x1, y); ctx.lineTo(x2, y);
        ctx.stroke();
        if (ln.showLabel && !st.isTrendlineFocusMode && y >= 18 && y <= m.plotH - 18 && (x2 - x1) > 95) {
          const collides = placedLabelYs.some(py => Math.abs(py - y) < 17);
          if (!collides) {
            placedLabelYs.push(y);
            const labelStr = `${ln.title} ${formatPrice(ln.price)}`;
            ctx.font = `500 9.5px ${UI_FONT}`;
            const tw = ctx.measureText(labelStr).width + 8;
            const rx = Math.min(x2 - 6, m.plotW - 6);
            ctx.fillStyle = hexAlpha(pal.canvasBg, 0.86);
            this._roundRect(ctx, rx - tw, y - 14.5, tw, 13, 2.5);
            ctx.fill();
            ctx.fillStyle = ln.color;
            ctx.textAlign = 'right';
            ctx.fillText(labelStr, rx - 4, y - 4.5);
          }
        }
        ctx.restore();
      };

      for (const ln of monthRes.lines) drawChartLine(ln);

      if (cfg.showMondayFib && indMod) {
        const monLines = indMod.mondayLines(st.mondayLevels, st.historicalMondays, {
          showInternal: Boolean(cfg.showInternalFib),
          showBounds: cs.showMondayBounds !== false,
          palette: pal,
          cutoffTime: st.replayCutoffTime,
          v19Weeks: v19.weeks,
        });
        for (const ln of monLines) drawChartLine(ln);
      }

      // 8. 4H Main Trendlines (V1.9 historical faded + live bright + clicked focus trendline)
      if (cfg.showTrendline) {
        const resHex = pal.darkCanvas ? (cs.tlResistanceDarkHex || '#92DCE5') : (cs.tlResistanceLightHex || '#2B2F36');
        const supHex = cs.tlSupportHex || '#EAAE67';
        const lw = Number(cs.tlLineWidth ?? 1.05);
        const histAlpha = Number(cs.tlHistoryOpacity ?? 0.34);

        for (const tl of (v19.trendlines || [])) {
          const baseHex = tl.isSupport ? supHex : resHex;
          const spanT = tl.bTime - tl.aTime;
          if (Math.abs(spanT) < 1) continue;
          const priceAt = (t) => tl.bPrice + (tl.bPrice - tl.aPrice) * (t - tl.bTime) / spanT;
          const sx = m.xAtTime(tl.startTime), sy = m.yForPrice(priceAt(tl.startTime));
          let seg;
          if (tl.isLive && st.replayCutoffTime == null) {
            const bx = m.xAtTime(tl.bTime), by = m.yForPrice(tl.bPrice);
            seg = clipRay(sx, sy, bx, by, 0, 0, m.plotW, m.plotH);
          } else {
            const ex = m.xAtTime(tl.endTime), ey = m.yForPrice(priceAt(tl.endTime));
            seg = clipSegment(sx, sy, ex, ey, 0, 0, m.plotW, m.plotH);
          }
          if (!seg) continue;
          ctx.save();
          ctx.strokeStyle = hexAlpha(baseHex, tl.isLive ? 0.95 : histAlpha);
          ctx.lineWidth = tl.isLive ? Math.max(1.2, lw) : lw;
          ctx.beginPath();
          ctx.moveTo(seg[0], seg[1]); ctx.lineTo(seg[2], seg[3]);
          ctx.stroke();
          ctx.restore();
        }

        // Event-locked or backend authoritative 4H trendline
        if (st.activeTrendline && Number.isFinite(st.activeTrendline.a_ms) && Number.isFinite(st.activeTrendline.b_ms)) {
          const tl = st.activeTrendline;
          const aT = tl.a_ms / 1000, bT = tl.b_ms / 1000;
          const ax = m.xAtTime(aT), ay = m.yForPrice(tl.a_price);
          const bx = m.xAtTime(bT), by = m.yForPrice(tl.b_price);
          const seg = clipRay(ax, ay, bx, by, 0, 0, m.plotW, m.plotH);
          if (seg) {
            ctx.save();
            ctx.strokeStyle = st.isTrendlineFocusMode ? pal.accent : resHex;
            ctx.lineWidth = st.isTrendlineFocusMode ? 1.8 : 1.3;
            ctx.beginPath();
            ctx.moveTo(seg[0], seg[1]); ctx.lineTo(seg[2], seg[3]);
            ctx.stroke();
            ctx.restore();
          }
        }
      }

      // 9. Candlesticks (1:1 physical-pixel crisp rendering with V1.9 Monday-green/grey or custom palette)
      const { bodyW, wickW } = candleGeometry(m.spacing, dpr);
      const useV19Palette = Boolean(cfg.showCloud && cfg.useV19CandlePalette);
      const showKeyBlue = Boolean(cfg.showCloud && cfg.showV19KeyCandles);
      const cStyle = st.candleStyle || {};
      const keyWins = showKeyBlue ? (v19.keyCandleWindows || []) : [];

      for (let i = m.startIdx; i <= m.endIdx; i++) {
        const b = bars[i];
        if (!b) continue;
        const x = snap(m.xForIndex(i));
        const yO = snap(m.yForPrice(b.open));
        const yC = snap(m.yForPrice(b.close));
        const yH = snap(m.yForPrice(b.high));
        const yL = snap(m.yForPrice(b.low));
        const bull = b.close >= b.open;

        let bodyCol, wickCol;
        if (useV19Palette) {
          let isKey = false;
          for (let k = 0; k < keyWins.length; k++) {
            if (b.time >= keyWins[k].start && b.time < keyWins[k].end) { isKey = true; break; }
          }
          if (isKey) {
            bodyCol = wickCol = pal.v19CandleKey;
          } else if (indMod?.isNyMonday(b.time, m.step)) {
            bodyCol = wickCol = cs.mondayCandleHex || pal.v19CandleMonday;
          } else {
            bodyCol = wickCol = cs.ordinaryCandleHex || pal.v19CandleOrdinary;
          }
        } else if (cStyle.useCustomColors) {
          bodyCol = bull ? (cStyle.upBodyHex || pal.candleBull) : (cStyle.downBodyHex || pal.candleBear);
          wickCol = bull ? (cStyle.upWickHex || bodyCol) : (cStyle.downWickHex || bodyCol);
        } else {
          bodyCol = wickCol = bull ? pal.candleBull : pal.candleBear;
        }

        // Wick
        ctx.fillStyle = wickCol;
        ctx.fillRect(snap(x - wickW / 2), Math.min(yH, yL), wickW, Math.max(1, Math.abs(yL - yH)));

        // Body
        const top = Math.min(yO, yC);
        const bh = Math.max(1, Math.abs(yC - yO));
        const bx = snap(x - bodyW / 2);
        if (bull && cfg.hollowBullCandles && bodyW >= 3 && bh >= 3) {
          ctx.fillStyle = pal.canvasBg;
          ctx.fillRect(bx, top, bodyW, bh);
          ctx.strokeStyle = bodyCol;
          ctx.lineWidth = 1;
          ctx.strokeRect(bx + 0.5, top + 0.5, bodyW - 1, bh - 1);
        } else {
          ctx.fillStyle = bodyCol;
          ctx.fillRect(bx, top, bodyW, bh);
        }
      }

      // 10. Dual MA V1.1 (SMA/EMA 20/60/120)
      if (cfg.showAverages && st.indicators?.averages?.length) {
        ctx.lineWidth = Number(maSet.lineWidth ?? 1.15);
        for (const series of st.indicators.averages) {
          ctx.strokeStyle = series.color;
          ctx.beginPath();
          let started = false;
          for (let i = Math.max(0, m.startIdx - 1); i <= Math.min(bars.length - 1, m.endIdx + 1); i++) {
            const v = series.values[i];
            if (!Number.isFinite(v)) { started = false; continue; }
            const x = m.xForIndex(i), y = m.yForPrice(v);
            if (!started) { ctx.moveTo(x, y); started = true; } else ctx.lineTo(x, y);
          }
          ctx.stroke();
        }
      }

      // 11. V1.9 Outside-Boundary Stoch Markers (✓ / ×)
      if (cfg.showCloud && cfg.showV19Markers && v19.markers?.length) {
        const visL = m.timeAtX(-20), visR = m.timeAtX(m.plotW + 20);
        ctx.font = '700 12px -apple-system, BlinkMacSystemFont, sans-serif';
        ctx.textAlign = 'center';
        for (const mk of v19.markers) {
          if (mk.time < visL || mk.time > visR) continue;
          const x = m.xAtTime(mk.time);
          const y = m.yForPrice(mk.price);
          ctx.fillStyle = mk.bullish ? '#10B981' : '#EF4444';
          ctx.fillText(mk.bullish ? '✓' : '×', x, mk.bullish ? y + 14 : y - 6);
        }
      }

      // 12. Order Signal V3.0 Overlays (from /api/order-signal-v3/overlay)
      if (cfg.showOrderSignalV3 && st.orderSignalV3) {
        this._drawOrderSignalV3(ctx, m, st.orderSignalV3, indSet.orderSignalV3 || {}, pal);
      }

      // 13. Paper Trades & Strategy Backtest Replay Overlays
      if (st.replayPayload) {
        this._drawReplayTradeOverlay(ctx, m, st.replayPayload, pal);
      }
      if (cfg.showPaperTrades && st.paperTrades?.length) {
        this._drawPaperOverlays(ctx, m, st.paperTrades, pal);
      }

      // 14. Event Markers (clicked signal highlight — crisp pill + dashed vertical guide)
      if (st.eventMarkers?.length) {
        for (const em of st.eventMarkers) {
          if (!Number.isFinite(em.time) || !Number.isFinite(em.price)) continue;
          const x = m.xAtTime(em.time), y = m.yForPrice(em.price);
          if (x < -40 || x > m.plotW + 40) continue;
          ctx.save();
          const col = em.bullish ? pal.bull : pal.bear;
          if (em.highlight) {
            ctx.strokeStyle = hexAlpha(col, 0.42);
            ctx.lineWidth = 1;
            ctx.setLineDash([3, 3]);
            ctx.beginPath(); ctx.moveTo(snapHalf(x), 0); ctx.lineTo(snapHalf(x), m.plotH); ctx.stroke();
            ctx.setLineDash([]);
          }
          const clampedY = Math.max(26, Math.min(m.plotH - 26, y));
          ctx.fillStyle = col;
          ctx.strokeStyle = pal.canvasBg;
          ctx.lineWidth = 1.6;
          ctx.beginPath();
          ctx.arc(x, clampedY, 4.5, 0, Math.PI * 2);
          ctx.fill(); ctx.stroke();
          if (em.title) {
            ctx.font = `600 10px ${UI_FONT}`;
            const tw = ctx.measureText(em.title).width + 12;
            const by = em.bullish ? Math.min(m.plotH - 22, clampedY + 11) : Math.max(8, clampedY - 29);
            const bx = Math.max(6, Math.min(m.plotW - tw - 6, x - tw / 2));
            ctx.fillStyle = col;
            this._roundRect(ctx, bx, by, tw, 18, 4);
            ctx.fill();
            ctx.fillStyle = '#FFFFFF';
            ctx.textAlign = 'center';
            ctx.fillText(em.title, bx + tw / 2, by + 12.5);
          }
          ctx.restore();
        }
      }

      // 15. Draggable Price Alerts
      this._drawPriceAlerts(ctx, m, st.priceAlerts || [], pal, snapHalf);

      // 16. User Drawings + Draft Drawing
      if (cfg.showDrawings) {
        for (const item of (st.drawings || [])) {
          this._drawDrawingItem(ctx, m, item, item.id === this.selectedDrawingId, pal);
        }
        if (this.draftDrawing) {
          this._drawDrawingItem(ctx, m, this.draftDrawing, true, pal, true);
        }
      }

      // 17. Bar Replay Cut Preview Line
      if (st.isReplayPicking && this.hover) {
        ctx.save();
        ctx.strokeStyle = pal.accent;
        ctx.lineWidth = 1.5;
        ctx.setLineDash([4, 3]);
        ctx.beginPath();
        ctx.moveTo(snapHalf(this.hover.x), 0);
        ctx.lineTo(snapHalf(this.hover.x), m.plotH);
        ctx.stroke();
        ctx.fillStyle = hexAlpha(pal.accent, 0.08);
        ctx.fillRect(this.hover.x, 0, m.plotW - this.hover.x, m.plotH);
        ctx.restore();
      }

      // 18. Last Price Horizontal Dashed Line
      const lastBar = bars[bars.length - 1];
      if (lastBar && cStyle.showLastPriceLine !== false) {
        const ly = snapHalf(m.yForPrice(lastBar.close));
        if (ly >= 0 && ly <= m.plotH) {
          ctx.save();
          ctx.strokeStyle = hexAlpha(lastBar.close >= lastBar.open ? pal.bull : pal.bear, 0.65);
          ctx.lineWidth = 1;
          ctx.setLineDash([2, 3]);
          ctx.beginPath(); ctx.moveTo(0, ly); ctx.lineTo(m.plotW, ly); ctx.stroke();
          ctx.restore();
        }
      }

      // 19. Crosshair lines
      if (this.hover && this.hover.x >= 0 && this.hover.x <= m.plotW && this.hover.y >= 0 && this.hover.y <= m.plotH) {
        ctx.save();
        ctx.strokeStyle = hexAlpha(pal.canvasTextMuted, 0.55);
        ctx.lineWidth = 1;
        ctx.setLineDash([4, 4]);
        ctx.beginPath();
        ctx.moveTo(snapHalf(this.hover.x), 0); ctx.lineTo(snapHalf(this.hover.x), m.plotH);
        ctx.moveTo(0, snapHalf(this.hover.y)); ctx.lineTo(m.plotW, snapHalf(this.hover.y));
        ctx.stroke();
        ctx.restore();
      }

      ctx.restore(); // End Plot Clip

      // 20. Axes Frame, Ticks, Last Price Pill + Countdown, Crosshair Pills
      this._drawAxesFrame(ctx, m, pal, snapHalf, priceTicks, timeTicks, lastBar, cStyle);

      ctx.restore();

      // Emit hovered/latest bar OHLC to legend HUD + viewport scrollback state
      const inspected = this._hoveredBar(m) || lastBar;
      this.cb.onHoverBar?.(inspected, lastBar);
      const scrolledBack = this.rightOffsetBars < -6;
      if (scrolledBack !== this._lastScrolledBack) {
        this._lastScrolledBack = scrolledBack;
        this.cb.onViewportChange?.({ scrolledBack });
      }
    }

    _drawOrderSignalV3(ctx, m, snap, settings, pal) {
      const visL = m.timeAtX(-20) * 1000, visR = m.timeAtX(m.plotW + 20) * 1000;
      if (settings.showSRLines !== false && Array.isArray(snap.sr_lines)) {
        for (const sr of snap.sr_lines) {
          const y = m.yForPrice(sr.price);
          if (y < 0 || y > m.plotH) continue;
          const x1 = Math.max(0, m.xAtTime(sr.start_ms / 1000));
          const x2 = Math.min(m.plotW, m.xAtTime(sr.end_ms / 1000) + 40);
          ctx.save();
          ctx.strokeStyle = sr.is_resistance ? 'rgba(239,68,68,0.55)' : 'rgba(16,185,129,0.55)';
          ctx.lineWidth = 1;
          ctx.setLineDash([4, 3]);
          ctx.beginPath(); ctx.moveTo(x1, y); ctx.lineTo(x2, y); ctx.stroke();
          ctx.restore();
        }
      }
      const drawBadge = (ev, bg, fg, text) => {
        const tMs = Number(ev.time_ms);
        if (tMs < visL || tMs > visR) return;
        const x = m.xAtTime(tMs / 1000), y = m.yForPrice(ev.price);
        const isLong = ev.direction === 'long';
        const by = isLong ? y + 18 : y - 18;
        ctx.save();
        ctx.font = '600 9.5px -apple-system, BlinkMacSystemFont, sans-serif';
        const tw = ctx.measureText(text).width + 8;
        ctx.fillStyle = bg;
        this._roundRect(ctx, x - tw / 2, by - 8, tw, 15, 3);
        ctx.fill();
        ctx.fillStyle = fg;
        ctx.textAlign = 'center';
        ctx.fillText(text, x, by + 3);
        ctx.restore();
      };
      for (const ev of (snap.spa || [])) {
        drawBadge(ev, ev.direction === 'long' ? 'rgba(13,148,136,0.9)' : 'rgba(190,18,60,0.9)', '#fff', ev.direction === 'long' ? 'SPA多' : 'SPA空');
      }
      for (const ev of (snap.real || [])) {
        drawBadge(ev, ev.direction === 'long' ? 'rgba(16,185,129,0.9)' : 'rgba(244,63,94,0.9)', '#fff', ev.direction === 'long' ? 'Real多' : 'Real空');
      }
      for (const ev of (snap.agg || [])) {
        const perf = ev.signal_kind === 'agg_perfect';
        const bg = perf ? '#D97706' : (ev.direction === 'long' ? '#059669' : '#DC2626');
        const label = `${perf ? '⭐' : '🔥'}${ev.direction === 'long' ? '聚多' : '聚空'}${ev.score ? ' ' + ev.score : ''}`;
        drawBadge(ev, bg, '#fff', label);
      }
      if (settings.showOscBadge !== false && snap.osc_badge) {
        const ob = snap.osc_badge;
        const text = `Osc ${Number(ob.value).toFixed(0)}%`;
        ctx.save();
        ctx.font = `600 10px ${UI_FONT}`;
        const tw = ctx.measureText(text).width + 12;
        ctx.fillStyle = ob.value >= 70 ? 'rgba(239,68,68,0.85)' : ob.value <= 30 ? 'rgba(16,185,129,0.85)' : 'rgba(100,116,139,0.82)';
        this._roundRect(ctx, m.plotW - tw - 10, 10, tw, 18, 4);
        ctx.fill();
        ctx.fillStyle = '#fff';
        ctx.textAlign = 'center';
        ctx.fillText(text, m.plotW - tw / 2 - 10, 23);
        ctx.restore();
      }
    }

    _drawReplayTradeOverlay(ctx, m, rp, pal) {
      const entry = Number(rp.entry), stop = Number(rp.stop), target = Number(rp.target), exit = Number(rp.exit);
      const entryT = Number(rp.entry_ms) / 1000, exitT = Number(rp.exit_ms) / 1000;
      if (!Number.isFinite(entry) || !Number.isFinite(entryT)) return;
      const x1 = m.xAtTime(entryT);
      const x2 = Number.isFinite(exitT) && exitT > entryT ? m.xAtTime(exitT) : x1 + 40;
      const yE = m.yForPrice(entry);
      if (Number.isFinite(target)) {
        const yT = m.yForPrice(target);
        ctx.fillStyle = 'rgba(16,185,129,0.16)';
        ctx.fillRect(x1, Math.min(yE, yT), Math.max(4, x2 - x1), Math.abs(yT - yE));
      }
      if (Number.isFinite(stop)) {
        const yS = m.yForPrice(stop);
        ctx.fillStyle = 'rgba(244,63,94,0.18)';
        ctx.fillRect(x1, Math.min(yE, yS), Math.max(4, x2 - x1), Math.abs(yS - yE));
      }
      if (Number.isFinite(exit) && Number.isFinite(exitT)) {
        const yX = m.yForPrice(exit);
        ctx.save();
        ctx.strokeStyle = rp.pnl >= 0 ? pal.bull : pal.bear;
        ctx.lineWidth = 1.6;
        ctx.setLineDash([4, 3]);
        ctx.beginPath(); ctx.moveTo(x1, yE); ctx.lineTo(x2, yX); ctx.stroke();
        ctx.restore();
        ctx.fillStyle = rp.pnl >= 0 ? pal.bull : pal.bear;
        ctx.beginPath(); ctx.arc(x2, yX, 4.5, 0, Math.PI * 2); ctx.fill();
      }
      ctx.fillStyle = pal.accent;
      ctx.beginPath(); ctx.arc(x1, yE, 4.5, 0, Math.PI * 2); ctx.fill();
    }

    _drawPaperOverlays(ctx, m, trades, pal) {
      for (const t of trades) {
        const x1 = m.xAtTime(t.entryTime);
        const y1 = m.yForPrice(t.entry);
        if (x1 < -60 || x1 > m.plotW + 60) continue;
        ctx.save();
        ctx.fillStyle = t.side >= 0 ? pal.bull : pal.bear;
        ctx.beginPath();
        ctx.arc(x1, y1, t.isSelected ? 5 : 3.5, 0, Math.PI * 2);
        ctx.fill();
        if (t.exitTime && t.exitPrice) {
          const x2 = m.xAtTime(t.exitTime), y2 = m.yForPrice(t.exitPrice);
          ctx.strokeStyle = hexAlpha((t.pnl ?? 0) >= 0 ? pal.bull : pal.bear, t.isSelected ? 0.9 : 0.45);
          ctx.lineWidth = t.isSelected ? 1.6 : 1;
          ctx.setLineDash([3, 3]);
          ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
        }
        ctx.restore();
      }
    }

    _drawPriceAlerts(ctx, m, alerts, pal, snapHalf) {
      for (const a of alerts) {
        if (!a || a.status === 'triggered') continue;
        const price = (this.draggingAlert && this.draggingAlert.id === a.id) ? this.draggingAlert.previewPrice : Number(a.target_price);
        if (!Number.isFinite(price)) continue;
        const y = snapHalf(m.yForPrice(price));
        if (y < -12 || y > m.plotH + 12) continue;
        ctx.save();
        ctx.strokeStyle = '#F59E0B';
        ctx.lineWidth = (this.draggingAlert && this.draggingAlert.id === a.id) ? 1.6 : 1.1;
        ctx.setLineDash([5, 4]);
        ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(m.plotW, y); ctx.stroke();
        ctx.setLineDash([]);
        const label = `🔔 ${a.direction === 'below' ? '≤' : '≥'} ${formatPrice(price)}`;
        ctx.font = `600 10px ${UI_FONT}`;
        const tw = ctx.measureText(label).width + 14;
        const bx = m.plotW - tw - 8, by = y - 10;
        ctx.fillStyle = pal.darkCanvas ? '#272214' : '#FFFBEB';
        ctx.strokeStyle = '#F59E0B';
        ctx.lineWidth = 1;
        this._roundRect(ctx, bx, by, tw, 20, 10);
        ctx.fill(); ctx.stroke();
        ctx.fillStyle = pal.darkCanvas ? '#FBBF24' : '#B45309';
        ctx.textAlign = 'center';
        ctx.fillText(label, bx + tw / 2, by + 13.5);
        ctx.restore();
      }
    }

    _drawDrawingItem(ctx, m, item, selected, pal, isDraft = false) {
      const pts = item.points || [];
      if (!pts.length) return;
      const col = item.color || pal.accent;
      const lw = Number(item.lineWidth || 1.4);
      const dash = item.lineStyle === 'dashed' ? [6, 4] : item.lineStyle === 'dotted' ? [2, 3] : [];
      const toXY = (p) => [m.xAtTime(p.time), m.yForPrice(p.price)];

      ctx.save();
      ctx.strokeStyle = col;
      ctx.fillStyle = col;
      ctx.lineWidth = lw;
      if (dash.length) ctx.setLineDash(dash);

      if (item.type === 'hline') {
        const [, y] = toXY(pts[0]);
        ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(m.plotW, y); ctx.stroke();
      } else if (item.type === 'hray') {
        const [x, y] = toXY(pts[0]);
        ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(m.plotW, y); ctx.stroke();
      } else if (item.type === 'vline') {
        const [x] = toXY(pts[0]);
        ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, m.plotH); ctx.stroke();
      } else if (item.type === 'text') {
        const [x, y] = toXY(pts[0]);
        ctx.font = '600 12.5px -apple-system, BlinkMacSystemFont, sans-serif';
        ctx.textAlign = 'left';
        ctx.fillText(item.text || '标注', x, y);
      } else if (pts.length >= 2) {
        const [x1, y1] = toXY(pts[0]);
        const [x2, y2] = toXY(pts[1]);
        if (item.type === 'trend') {
          ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
        } else if (item.type === 'ray') {
          const seg = clipRay(x1, y1, x2, y2, 0, 0, m.plotW, m.plotH);
          if (seg) { ctx.beginPath(); ctx.moveTo(seg[0], seg[1]); ctx.lineTo(seg[2], seg[3]); ctx.stroke(); }
        } else if (item.type === 'rect' || item.type === 'zoomIn') {
          const rx = Math.min(x1, x2), ry = Math.min(y1, y2), rw = Math.abs(x2 - x1), rh = Math.abs(y2 - y1);
          ctx.fillStyle = hexAlpha(col, item.type === 'zoomIn' ? 0.14 : 0.12);
          ctx.fillRect(rx, ry, rw, rh);
          ctx.strokeRect(rx, ry, rw, rh);
        } else if (item.type === 'channel') {
          const dy = pts.length >= 3 ? (toXY(pts[2])[1] - y2) : -40;
          ctx.fillStyle = hexAlpha(col, 0.08);
          ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.lineTo(x2, y2 + dy); ctx.lineTo(x1, y1 + dy); ctx.closePath(); ctx.fill();
          ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.moveTo(x1, y1 + dy); ctx.lineTo(x2, y2 + dy); ctx.stroke();
        } else if (item.type === 'fib') {
          const fib = item.fibSettings || this.state.fibSettings || themesMod?.DEFAULT_FIB_SETTINGS;
          const p0 = pts[0].price, p1 = pts[1].price, diff = p1 - p0;
          const lx = Math.min(x1, x2), rx = fib.extendRight ? m.plotW : Math.max(x1, x2);
          const levels = (fib.levels || []).filter(l => l.enabled);
          ctx.font = `500 10px ${UI_FONT}`;
          ctx.textAlign = 'left';
          for (let i = 0; i < levels.length; i++) {
            const lv = levels[i];
            const pv = p1 - diff * lv.ratio;
            const y = m.yForPrice(pv);
            ctx.strokeStyle = lv.color;
            ctx.lineWidth = 1;
            ctx.setLineDash([]);
            ctx.beginPath(); ctx.moveTo(lx, y); ctx.lineTo(rx, y); ctx.stroke();
            if (i > 0 && fib.fillOpacity > 0) {
              const prevY = m.yForPrice(p1 - diff * levels[i - 1].ratio);
              ctx.fillStyle = hexAlpha(lv.color, fib.fillOpacity);
              ctx.fillRect(lx, Math.min(prevY, y), rx - lx, Math.abs(y - prevY));
            }
            if (fib.showLabels !== false) {
              ctx.fillStyle = lv.color;
              ctx.fillText(`${lv.ratio} (${formatPrice(pv)})`, lx + 4, y - 3);
            }
          }
        } else if (item.type === 'long' || item.type === 'short') {
          const isLong = item.type === 'long';
          const entry = pts[0].price;
          const target = pts[1].price;
          const stop = pts[2]?.price ?? (entry - (target - entry) * 0.5);
          const lx = Math.min(x1, x2), rx = Math.max(x1, x2, lx + 48);
          const yE = m.yForPrice(entry), yT = m.yForPrice(target), yS = m.yForPrice(stop);
          ctx.fillStyle = 'rgba(16,185,129,0.20)';
          ctx.fillRect(lx, Math.min(yE, yT), rx - lx, Math.abs(yT - yE));
          ctx.fillStyle = 'rgba(244,63,94,0.22)';
          ctx.fillRect(lx, Math.min(yE, yS), rx - lx, Math.abs(yS - yE));
          ctx.strokeStyle = pal.canvasTextSecondary;
          ctx.lineWidth = 1;
          ctx.beginPath(); ctx.moveTo(lx, yE); ctx.lineTo(rx, yE); ctx.stroke();
          const risk = Math.abs(entry - stop), rew = Math.abs(target - entry);
          const rr = risk > 0 ? (rew / risk).toFixed(2) : '—';
          const pct = entry > 0 ? (((target - entry) / entry) * 100).toFixed(2) : '0';
          ctx.fillStyle = pal.canvasTextPrimary;
          ctx.font = `600 10px ${UI_FONT}`;
          ctx.fillText(`${isLong ? '多' : '空'} · RR ${rr} (${pct}%)`, lx + 6, yE - 4);
        } else if (item.type === 'measure') {
          const rx = Math.min(x1, x2), ry = Math.min(y1, y2), rw = Math.abs(x2 - x1), rh = Math.abs(y2 - y1);
          const up = pts[1].price >= pts[0].price;
          const c = up ? '#2962FF' : '#F23645';
          ctx.fillStyle = hexAlpha(c, 0.14);
          ctx.fillRect(rx, ry, rw, rh);
          ctx.strokeStyle = c; ctx.lineWidth = 1; ctx.strokeRect(rx, ry, rw, rh);
          const dp = pts[1].price - pts[0].price;
          const pct = pts[0].price > 0 ? (dp / pts[0].price) * 100 : 0;
          const barCnt = Math.round(Math.abs(pts[1].time - pts[0].time) / m.step);
          const txt = `${dp >= 0 ? '+' : ''}${formatPrice(dp)} (${pct >= 0 ? '+' : ''}${pct.toFixed(2)}%) · ${barCnt}根`;
          ctx.font = `600 10.5px ${UI_FONT}`;
          const tw = ctx.measureText(txt).width + 14;
          const bx = rx + rw / 2 - tw / 2, by = up ? ry - 24 : ry + rh + 6;
          ctx.fillStyle = c;
          this._roundRect(ctx, bx, by, tw, 19, 4);
          ctx.fill();
          ctx.fillStyle = '#fff'; ctx.textAlign = 'center';
          ctx.fillText(txt, bx + tw / 2, by + 13);
        }
      }

      // Draw selection anchor handles
      if (selected && !isDraft) {
        ctx.setLineDash([]);
        for (const p of pts) {
          const [px, py] = toXY(p);
          ctx.fillStyle = '#FFFFFF';
          ctx.strokeStyle = pal.accent;
          ctx.lineWidth = 1.6;
          ctx.beginPath(); ctx.arc(px, py, 4.5, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
        }
      }
      ctx.restore();
    }

    _computeTimeTicks(m) {
      const minGap = 86;
      const leftT = m.timeAtX(0), rightT = m.timeAtX(m.plotW);
      const minStep = Math.max(m.step, (minGap / Math.max(0.5, m.spacing)) * m.step);
      const cands = [300, 600, 900, 1800, 3600, 7200, 10800, 14400, 21600, 43200, 86400, 172800, 259200, 432000, 604800, 1209600, 2592000];
      const stepSec = cands.find(c => c >= minStep) || Math.ceil(minStep / 86400) * 86400;
      const tzOff = 8 * 3600;
      const firstTick = Math.ceil((leftT + tzOff) / stepSec) * stepSec - tzOff;
      const ticks = [];
      let lastX = -999, prevDay = '';
      for (let t = firstTick, k = 0; t <= rightT && k < 48; t += stepSec, k++) {
        const x = m.xAtTime(t);
        if (x >= 28 && x <= m.plotW - 28 && x - lastX >= minGap) {
          const d = new Date(t * 1000);
          const dayStr = bjAxisDate.format(d);
          const isMajor = stepSec >= 86400 || dayStr !== prevDay;
          const text = stepSec >= 86400 ? dayStr : (dayStr !== prevDay ? dayStr : bjAxisTime.format(d));
          ticks.push({ t, x, text, isMajor });
          lastX = x;
          prevDay = dayStr;
        }
      }
      return ticks;
    }

    _drawAxesFrame(ctx, m, pal, snapHalf, priceTicks = [], timeTicks = [], lastBar = null, cStyle = {}) {
      // Hairline borders
      ctx.strokeStyle = pal.canvasHairline;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(snapHalf(m.plotW), 0); ctx.lineTo(snapHalf(m.plotW), this.height);
      ctx.moveTo(0, snapHalf(m.plotH)); ctx.lineTo(this.width, snapHalf(m.plotH));
      ctx.stroke();

      // Right price ticks (1:1 macOS SF Pro Text — crisp proportional digits, zero Menlo typewriter look)
      ctx.font = `400 11px ${UI_FONT}`;
      ctx.fillStyle = pal.canvasTextMuted;
      ctx.textAlign = 'left';
      for (const p of priceTicks) {
        const y = m.yForPrice(p);
        if (y < 10 || y > m.plotH - 8) continue;
        ctx.fillText(formatPrice(p), m.plotW + 6, y + 3.5);
      }

      // Bottom time ticks
      ctx.textAlign = 'center';
      for (const tk of timeTicks) {
        ctx.fillStyle = tk.isMajor ? pal.canvasTextSecondary : pal.canvasTextMuted;
        ctx.font = tk.isMajor ? `600 11px ${UI_FONT}` : `400 11px ${UI_FONT}`;
        ctx.fillText(tk.text, tk.x, m.plotH + 17);
      }

      // Last price + countdown pill on right axis
      if (lastBar) {
        const ly = Math.max(12, Math.min(m.plotH - 18, m.yForPrice(lastBar.close)));
        const pillCol = lastBar.close >= lastBar.open ? pal.bull : pal.bear;
        const showCd = cStyle.showCountdown !== false && !this.state.replayPayload && !this.state.isBarReplayActive;
        const h = showCd ? 30 : 18;
        ctx.fillStyle = pillCol;
        this._roundRect(ctx, m.plotW + 2, ly - 9, RIGHT_AXIS_W - 4, h, 3);
        ctx.fill();
        ctx.fillStyle = '#FFFFFF';
        ctx.textAlign = 'left';
        ctx.font = `600 11px ${UI_FONT}`;
        ctx.fillText(formatPrice(lastBar.close), m.plotW + 6, ly + 3.5);
        if (showCd) {
          ctx.font = `500 9.5px ${UI_FONT}`;
          ctx.fillStyle = 'rgba(255,255,255,0.88)';
          ctx.fillText(formatCountdown(m.step), m.plotW + 6, ly + 16.5);
        }
      }

      // Crosshair axis pills
      if (this.hover && this.hover.x >= 0 && this.hover.x <= m.plotW && this.hover.y >= 0 && this.hover.y <= m.plotH) {
        const hp = m.priceAtY(this.hover.y);
        const hy = Math.max(10, Math.min(m.plotH - 10, this.hover.y));
        ctx.fillStyle = pal.crosshairBadgeBg;
        this._roundRect(ctx, m.plotW + 2, hy - 9, RIGHT_AXIS_W - 4, 18, 3);
        ctx.fill();
        ctx.fillStyle = pal.crosshairBadgeFg;
        ctx.textAlign = 'left';
        ctx.font = `600 11px ${UI_FONT}`;
        ctx.fillText(formatPrice(hp), m.plotW + 6, hy + 3.5);

        const ht = m.timeAtX(this.hover.x);
        const tLabel = bjCrosshair.format(new Date(ht * 1000));
        ctx.font = `600 10.5px ${UI_FONT}`;
        const tw = ctx.measureText(tLabel).width + 12;
        const tx = Math.max(4, Math.min(m.plotW - tw - 4, this.hover.x - tw / 2));
        ctx.fillStyle = pal.crosshairBadgeBg;
        this._roundRect(ctx, tx, m.plotH + 3, tw, 19, 3);
        ctx.fill();
        ctx.fillStyle = pal.crosshairBadgeFg;
        ctx.textAlign = 'center';
        ctx.fillText(tLabel, tx + tw / 2, m.plotH + 16);
      }
    }

    _roundRect(ctx, x, y, w, h, r) {
      const rr = Math.min(r, w / 2, h / 2);
      ctx.beginPath();
      ctx.moveTo(x + rr, y);
      ctx.arcTo(x + w, y, x + w, y + h, rr);
      ctx.arcTo(x + w, y + h, x, y + h, rr);
      ctx.arcTo(x, y + h, x, y, rr);
      ctx.arcTo(x, y, x + w, y, rr);
      ctx.closePath();
    }

    _hoveredBar(m) {
      if (!this.hover || !this.state.candles.length) return null;
      const idx = Math.round(m.indexAtX(this.hover.x));
      if (idx < 0 || idx >= this.state.candles.length) return null;
      return this.state.candles[idx];
    }

    _pointFromXY(x, y, useMagnet = true) {
      const m = this.mapper;
      if (!m) return { time: Date.now() / 1000, price: 0 };
      let time = m.timeAtX(x), price = m.priceAtY(y);
      const mag = this.state.magnetMode;
      if (useMagnet && mag !== 'off' && this.state.candles.length) {
        const idx = Math.max(0, Math.min(this.state.candles.length - 1, Math.round(m.indexAtX(x))));
        const bar = this.state.candles[idx];
        const bx = m.xForIndex(idx);
        if (Math.abs(bx - x) <= (mag === 'strong' ? 40 : 18)) {
          time = bar.time;
          const cands = [bar.open, bar.high, bar.low, bar.close];
          let bestP = price, bestD = mag === 'strong' ? Infinity : 22;
          for (const cp of cands) {
            const d = Math.abs(m.yForPrice(cp) - y);
            if (d < bestD) { bestD = d; bestP = cp; }
          }
          price = bestP;
        }
      }
      return { time, price };
    }

    _hitTestPriceAlert(x, y) {
      const m = this.mapper;
      if (!m) return null;
      for (const a of (this.state.priceAlerts || [])) {
        if (a.status === 'triggered') continue;
        const ay = m.yForPrice(Number(a.target_price));
        if (Math.abs(y - ay) <= 9 && x >= m.plotW - 140 && x <= m.plotW) return a;
      }
      return null;
    }

    _hitTestDrawing(x, y) {
      const m = this.mapper;
      if (!m || !this.state.overlayConfig?.showDrawings) return null;
      const drawings = this.state.drawings || [];
      for (let i = drawings.length - 1; i >= 0; i--) {
        const d = drawings[i];
        const pts = d.points || [];
        for (let pi = 0; pi < pts.length; pi++) {
          const px = m.xAtTime(pts[pi].time), py = m.yForPrice(pts[pi].price);
          if (Math.hypot(x - px, y - py) <= 9) return { drawing: d, part: 'handle', handleIndex: pi };
        }
        if (d.type === 'hline' && pts[0]) {
          if (Math.abs(y - m.yForPrice(pts[0].price)) <= 7) return { drawing: d, part: 'body' };
        } else if (d.type === 'hray' && pts[0]) {
          if (x >= m.xAtTime(pts[0].time) - 4 && Math.abs(y - m.yForPrice(pts[0].price)) <= 7) return { drawing: d, part: 'body' };
        } else if (d.type === 'vline' && pts[0]) {
          if (Math.abs(x - m.xAtTime(pts[0].time)) <= 7) return { drawing: d, part: 'body' };
        } else if (d.type === 'text' && pts[0]) {
          const tx = m.xAtTime(pts[0].time), ty = m.yForPrice(pts[0].price);
          if (x >= tx - 4 && x <= tx + 100 && y >= ty - 16 && y <= ty + 6) return { drawing: d, part: 'body' };
        } else if (pts.length >= 2) {
          const x1 = m.xAtTime(pts[0].time), y1 = m.yForPrice(pts[0].price);
          const x2 = m.xAtTime(pts[1].time), y2 = m.yForPrice(pts[1].price);
          if (d.type === 'trend' || d.type === 'ray') {
            if (distToSegment(x, y, x1, y1, x2, y2) <= 7) return { drawing: d, part: 'body' };
          } else {
            const minX = Math.min(x1, x2) - 4, maxX = Math.max(x1, x2) + 4;
            const minY = Math.min(y1, y2) - 4, maxY = Math.max(y1, y2) + 4;
            if (x >= minX && x <= maxX && y >= minY && y <= maxY) return { drawing: d, part: 'body' };
          }
        }
      }
      return null;
    }

    // ---- Pointer / Wheel / Touch Events ----

    _bindEvents() {
      const c = this.canvas;
      const localXY = (e) => {
        const r = c.getBoundingClientRect();
        return { x: e.clientX - r.left, y: e.clientY - r.top };
      };

      c.addEventListener('pointerdown', (e) => {
        if (e.button === 2) return;
        c.setPointerCapture?.(e.pointerId);
        const { x, y } = localXY(e);
        this.glide = null;
        const m = this.mapper;
        if (!m) return;

        // Multi-touch pinch zoom on mobile
        if (e.pointerType === 'touch') {
          this.touchPoints.set(e.pointerId, { x, y });
          if (this.touchPoints.size === 2) {
            clearTimeout(this.longPressTimer);
            const [p1, p2] = Array.from(this.touchPoints.values());
            this.pinchStart = {
              dist: Math.max(10, Math.hypot(p2.x - p1.x, p2.y - p1.y)),
              spacing: this.spacing,
              midX: (p1.x + p2.x) / 2,
              anchorIdx: m.indexAtX((p1.x + p2.x) / 2),
            };
            this.drag = null;
            return;
          }
          // Long-press touch crosshair
          clearTimeout(this.longPressTimer);
          this.longPressTimer = setTimeout(() => {
            this.touchCrosshairActive = true;
            this.hover = { x, y };
            this.drag = null;
            this.scheduleRender();
          }, 360);
        }

        // Bar Replay Cut Pick
        if (this.state.isReplayPicking && x < m.plotW && y < m.plotH) {
          const idx = Math.max(0, Math.min(this.state.candles.length - 1, Math.round(m.indexAtX(x))));
          this.cb.onPickReplayCutIndex?.(idx);
          return;
        }

        // Right price axis drag -> vertical zoom
        if (x >= m.plotW && y < m.plotH) {
          this.autoScale = false;
          this.manualDomain = { low: m.pLow, high: m.pHigh };
          this.drag = { mode: 'priceAxis', startY: y, startDomain: { ...this.manualDomain } };
          return;
        }
        // Bottom time axis drag -> horizontal zoom
        if (y >= m.plotH && x < m.plotW) {
          this.drag = { mode: 'timeAxis', startX: x, startSpacing: this.spacing };
          return;
        }

        // Price alert drag
        const alertHit = this._hitTestPriceAlert(x, y);
        if (alertHit) {
          this.draggingAlert = { id: alertHit.id, previewPrice: Number(alertHit.target_price) };
          this.drag = { mode: 'alert', alert: alertHit };
          this.scheduleRender();
          return;
        }

        // Active drawing tool creation
        const tool = this.state.activeTool || 'select';
        if (tool !== 'select' && x < m.plotW && y < m.plotH) {
          const pt = this._pointFromXY(x, y);
          if (tool === 'hline' || tool === 'hray' || tool === 'vline') {
            const item = { id: `drw-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`, type: tool, points: [pt], color: this.state.palette.accent, lineWidth: 1.4, lineStyle: 'solid' };
            this.cb.onCommitDrawing?.(item);
            this.selectDrawing(item.id);
            return;
          }
          if (tool === 'text') {
            this.cb.onRequestTextAnnotation?.(pt);
            return;
          }
          if (!this.draftDrawing) {
            this.draftDrawing = { id: `draft`, type: tool, points: [pt, pt], color: this.state.palette.accent, lineWidth: 1.4, lineStyle: 'solid' };
            this.drag = { mode: 'draw' };
            this.scheduleRender();
            return;
          } else {
            this._finalizeDraft(pt);
            return;
          }
        }

        // Select / edit existing drawing
        if (!this.state.drawingsLocked) {
          const hit = this._hitTestDrawing(x, y);
          if (hit) {
            this.selectDrawing(hit.drawing.id);
            this.drag = {
              mode: 'editDrawing', drawing: hit.drawing, part: hit.part, handleIndex: hit.handleIndex,
              startPt: this._pointFromXY(x, y, false),
              initialPoints: hit.drawing.points.map(p => ({ ...p })),
            };
            return;
          }
        }

        if (this.selectedDrawingId) this.selectDrawing(null);

        // Default: Pan chart
        this.drag = {
          mode: 'pan', startX: x, startY: y,
          startOffset: this.rightOffsetBars,
          startDomain: this.autoScale ? null : { low: m.pLow, high: m.pHigh },
          samples: [{ x, t: performance.now() }],
        };
      });

      c.addEventListener('pointermove', (e) => {
        const { x, y } = localXY(e);
        const m = this.mapper;
        if (!m) return;

        if (e.pointerType === 'touch' && this.touchPoints.has(e.pointerId)) {
          this.touchPoints.set(e.pointerId, { x, y });
          if (this.pinchStart && this.touchPoints.size === 2) {
            const [p1, p2] = Array.from(this.touchPoints.values());
            const dist = Math.max(10, Math.hypot(p2.x - p1.x, p2.y - p1.y));
            const nextSpacing = Math.max(MIN_SPACING, Math.min(MAX_SPACING, this.pinchStart.spacing * (dist / this.pinchStart.dist)));
            this.spacing = nextSpacing;
            const newRightIdx = this.pinchStart.anchorIdx + (m.plotW - this.pinchStart.midX) / nextSpacing;
            this.rightOffsetBars = this._clampOffset(newRightIdx - (this.state.candles.length - 1));
            this.scheduleRender();
            return;
          }
          if (this.touchCrosshairActive) {
            this.hover = { x, y };
            this.scheduleRender();
            return;
          }
          if (this.drag && Math.hypot(x - this.drag.startX, y - this.drag.startY) > 8) {
            clearTimeout(this.longPressTimer);
          }
        } else if (e.pointerType !== 'touch') {
          this.hover = { x, y };
        }

        if (!this.drag) {
          if (this.draftDrawing && this.draftDrawing.points.length >= 2) {
            this.draftDrawing.points[1] = this._pointFromXY(x, y);
          }
          this.scheduleRender();
          return;
        }

        if (this.drag.mode === 'pan') {
          const dx = x - this.drag.startX;
          this.rightOffsetBars = this._clampOffset(this.drag.startOffset - dx / Math.max(1, this.spacing));
          if (!this.autoScale && this.drag.startDomain) {
            const dy = y - this.drag.startY;
            const span = this.drag.startDomain.high - this.drag.startDomain.low;
            const shift = (dy / m.plotH) * span;
            this.manualDomain = { low: this.drag.startDomain.low + shift, high: this.drag.startDomain.high + shift };
          }
          this.drag.samples.push({ x, t: performance.now() });
          if (this.drag.samples.length > 6) this.drag.samples.shift();
          this._maybeTriggerHistoryLoad();
          this.scheduleRender();
        } else if (this.drag.mode === 'priceAxis') {
          const factor = Math.exp((y - this.drag.startY) * 0.006);
          const { low, high } = this.drag.startDomain;
          const mid = (low + high) / 2;
          const half = Math.max(1e-12, ((high - low) / 2) * factor);
          this.manualDomain = { low: Math.max(0, mid - half), high: mid + half };
          this.scheduleRender();
        } else if (this.drag.mode === 'timeAxis') {
          const factor = Math.exp((x - this.drag.startX) * -0.006);
          this.spacing = Math.max(MIN_SPACING, Math.min(MAX_SPACING, this.drag.startSpacing * factor));
          this.scheduleRender();
        } else if (this.drag.mode === 'alert') {
          this.draggingAlert = { id: this.drag.alert.id, previewPrice: Math.max(1e-12, m.priceAtY(y)) };
          this.scheduleRender();
        } else if (this.drag.mode === 'draw' && this.draftDrawing) {
          this.draftDrawing.points[1] = this._pointFromXY(x, y);
          this.scheduleRender();
        } else if (this.drag.mode === 'editDrawing') {
          const curPt = this._pointFromXY(x, y, this.drag.part === 'handle');
          const d = { ...this.drag.drawing, points: this.drag.initialPoints.map(p => ({ ...p })) };
          if (this.drag.part === 'handle') {
            d.points[this.drag.handleIndex] = curPt;
          } else {
            const dt = curPt.time - this.drag.startPt.time;
            const dp = curPt.price - this.drag.startPt.price;
            d.points = d.points.map(p => ({ time: p.time + dt, price: p.price + dp }));
          }
          this.cb.onUpdateDrawing?.(d, false);
        }
      });

      const finishPointer = (e) => {
        clearTimeout(this.longPressTimer);
        if (e.pointerType === 'touch') {
          this.touchPoints.delete(e.pointerId);
          if (this.touchPoints.size < 2) this.pinchStart = null;
          if (this.touchCrosshairActive && this.touchPoints.size === 0) {
            this.touchCrosshairActive = false;
            this.hover = null;
            this.scheduleRender();
          }
        }
        if (!this.drag) return;
        const drag = this.drag;
        this.drag = null;

        if (drag.mode === 'pan' && drag.samples.length >= 2) {
          const a = drag.samples[0], b = drag.samples[drag.samples.length - 1];
          const dt = (b.t - a.t) / 1000;
          if (dt > 0.005 && dt < 0.25) this._startInertia((b.x - a.x) / dt);
        } else if (drag.mode === 'alert' && this.draggingAlert) {
          const { id, previewPrice } = this.draggingAlert;
          this.draggingAlert = null;
          this.cb.onUpdatePriceAlert?.(id, previewPrice);
          this.scheduleRender();
        } else if (drag.mode === 'draw' && this.draftDrawing) {
          const { x, y } = localXY(e);
          const p0 = this.draftDrawing.points[0], p1 = this._pointFromXY(x, y);
          if (Math.hypot(this.mapper.xAtTime(p1.time) - this.mapper.xAtTime(p0.time), this.mapper.yForPrice(p1.price) - this.mapper.yForPrice(p0.price)) > 8) {
            this._finalizeDraft(p1);
          }
        } else if (drag.mode === 'editDrawing') {
          this.cb.onPersistDrawings?.();
        }
      };

      c.addEventListener('pointerup', finishPointer);
      c.addEventListener('pointercancel', finishPointer);
      c.addEventListener('pointerleave', () => {
        if (!this.drag) { this.hover = null; this.scheduleRender(); }
      });

      c.addEventListener('dblclick', (e) => {
        const { x, y } = localXY(e);
        if (!this.mapper) return;
        if (x >= this.mapper.plotW) {
          this.setAutoScale(true);
        } else if (y >= this.mapper.plotH) {
          this.scrollToLatest();
        } else {
          this.setAutoScale(true);
        }
      });

      c.addEventListener('wheel', (e) => {
        e.preventDefault();
        const m = this.mapper;
        if (!m) return;
        this.glide = null;
        const { x } = localXY(e);
        // Trackpad horizontal pan vs zoom
        if (Math.abs(e.deltaX) > Math.abs(e.deltaY) * 1.1 && !e.ctrlKey && !e.metaKey) {
          this.rightOffsetBars = this._clampOffset(this.rightOffsetBars + e.deltaX / Math.max(1, this.spacing));
          this._maybeTriggerHistoryLoad();
          this.scheduleRender();
          return;
        }
        const zoomDelta = e.ctrlKey ? -e.deltaY * 0.012 : -e.deltaY * 0.0022;
        const anchorIdx = m.indexAtX(Math.min(x, m.plotW));
        const nextSpacing = Math.max(MIN_SPACING, Math.min(MAX_SPACING, this.spacing * Math.exp(zoomDelta)));
        this.spacing = nextSpacing;
        const newRightIdx = anchorIdx + (m.plotW - Math.min(x, m.plotW)) / nextSpacing;
        this.rightOffsetBars = this._clampOffset(newRightIdx - (this.state.candles.length - 1));
        this._maybeTriggerHistoryLoad();
        this.scheduleRender();
      }, { passive: false });

      c.addEventListener('contextmenu', (e) => {
        e.preventDefault();
        const { x, y } = localXY(e);
        if (!this.mapper || x >= this.mapper.plotW || y >= this.mapper.plotH) return;
        const price = this.mapper.priceAtY(y);
        this.cb.onContextMenu?.({ clientX: e.clientX, clientY: e.clientY, price, isLogScale: this.isLogScale });
      });
    }

    _finalizeDraft(endPt) {
      const draft = this.draftDrawing;
      this.draftDrawing = null;
      if (!draft) return;
      if (draft.type === 'zoomIn') {
        const m = this.mapper;
        const t1 = Math.min(draft.points[0].time, endPt.time);
        const t2 = Math.max(draft.points[0].time, endPt.time);
        if (m && t2 > t1) {
          const spanBars = Math.max(6, (t2 - t1) / m.step);
          this.spacing = Math.max(MIN_SPACING, Math.min(MAX_SPACING, m.plotW / spanBars));
          const bars = this.state.candles;
          const lastT = bars[bars.length - 1].time;
          this.rightOffsetBars = this._clampOffset((t2 - lastT) / m.step);
        }
        this.cb.onFinishTransientTool?.();
        this.scheduleRender();
        return;
      }
      if (draft.type === 'measure') {
        // Keep measure briefly or commit
        const item = { ...draft, id: `drw-${Date.now()}`, points: [draft.points[0], endPt] };
        this.cb.onCommitDrawing?.(item);
        this.scheduleRender();
        return;
      }
      const pts = [draft.points[0], endPt];
      if (draft.type === 'long' || draft.type === 'short') {
        const entry = pts[0].price, target = pts[1].price;
        pts.push({ time: endPt.time, price: entry - (target - entry) * 0.5 });
      }
      const item = {
        id: `drw-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        type: draft.type, points: pts,
        color: this.state.palette.accent, lineWidth: 1.4, lineStyle: 'solid',
      };
      this.cb.onCommitDrawing?.(item);
      this.selectDrawing(item.id);
      this.scheduleRender();
    }

    destroy() {
      this.destroyed = true;
      clearInterval(this._countdownTimer);
      clearTimeout(this.longPressTimer);
      if (this.rafId) cancelAnimationFrame(this.rafId);
      this._ro?.disconnect();
    }
  }

  window.SpikeTerminalCanvas = { SpikeTerminalCanvas, formatPrice, formatCompactVol, formatCountdown };
})();
